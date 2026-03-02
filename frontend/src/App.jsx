import { useState, useRef, useEffect } from 'react'
import { v4 as uuidv4 } from 'uuid'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import './App.css'
import skyeLogo from './assets/skye_logo.jpg'

const API_BASE_URL = import.meta.env.VITE_API_URL || ''

const ThumbsUpIcon = () => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M14 9V5a3 3 0 0 0-3-3l-4 9v11h11.28a2 2 0 0 0 2-1.7l1.38-9a2 2 0 0 0-2-2.3zM7 22H4a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2h3"/>
  </svg>
)
const ThumbsDownIcon = () => (
  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <path d="M10 15v4a3 3 0 0 0 3 3l4-9V2H5.72a2 2 0 0 0-2 1.7l-1.38 9a2 2 0 0 0 2 2.3zm7-13h3a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2h-3"/>
  </svg>
)
const TraceIcon = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
    <circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>
  </svg>
)

const getCurrentTime = () => new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })

const AGENT_COLORS = {
  GuardrailsAgent:         '#e74c3c',
  TranslationAgent:        '#9b59b6',
  QueryUnderstandingAgent: '#2980b9',
  RetrievalAgent:          '#27ae60',
  ReRankingAgent:          '#16a085',
  GenerationAgent:         '#e67e22',
  PostValidationAgent:     '#f39c12',
  CachingAgent:            '#7f8c8d',
  ObservabilityAgent:      '#95a5a6',
  OrchestratorAgent:       '#2c3e50',
  AccessControlAgent:      '#1abc9c',
  EmbeddingAgent:          '#8e44ad',
  FeedbackAgent:           '#d35400',
}

function AgentTraceBadge({ agent, step, status, duration_ms }) {
  const color = AGENT_COLORS[agent] || '#555'
  const statusEmoji = { ok: '✓', cache_hit: '⚡', error: '✗', blocked: '🛡' }[status] || '⚙'
  return (
    <div style={{
      display: 'flex', alignItems: 'center', gap: 6, padding: '3px 8px',
      background: `${color}15`, borderLeft: `3px solid ${color}`,
      borderRadius: 4, fontSize: 11, marginBottom: 3, fontFamily: 'monospace'
    }}>
      <span style={{ color, fontWeight: 600, minWidth: 120 }}>{agent.replace('Agent', '')}</span>
      <span style={{ color: '#888' }}>›</span>
      <span style={{ color: '#444', flex: 1 }}>{step}</span>
      <span style={{ color: ['ok','cache_hit'].includes(status) ? '#27ae60' : '#e74c3c' }}>
        {statusEmoji} {duration_ms}ms
      </span>
    </div>
  )
}

function TracePanel({ traces, sessionId, onClose }) {
  const sessionTraces = traces.filter(t => t.session_id === sessionId)
  return (
    <div style={{
      position: 'fixed', right: 0, top: 0, bottom: 0, width: 360,
      background: '#fff', borderLeft: '1px solid #e0e0e0',
      boxShadow: '-4px 0 20px rgba(0,0,0,0.1)', zIndex: 1000,
      display: 'flex', flexDirection: 'column', overflowY: 'auto'
    }}>
      <div style={{
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        padding: '14px 16px', background: '#1a2332', color: '#fff', position: 'sticky', top: 0
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontWeight: 600, fontSize: 14 }}>
          <TraceIcon /> Agent Pipeline Traces
        </div>
        <button onClick={onClose} style={{ background: 'none', border: 'none', color: '#fff', cursor: 'pointer', fontSize: 18 }}>×</button>
      </div>
      <div style={{ padding: 12 }}>
        <div style={{ fontSize: 11, color: '#888', marginBottom: 8 }}>
          Session: {sessionId?.slice(0, 8)}… — {sessionTraces.length} events
        </div>
        {sessionTraces.length === 0 ? (
          <div style={{ color: '#aaa', textAlign: 'center', marginTop: 40, fontSize: 13 }}>
            No traces yet. Send a message to see agent activity.
          </div>
        ) : sessionTraces.map((t, i) => <AgentTraceBadge key={i} {...t} />)}
        <div style={{ marginTop: 20, borderTop: '1px solid #eee', paddingTop: 12 }}>
          <div style={{ fontSize: 11, color: '#888', marginBottom: 8, fontWeight: 600 }}>PIPELINE AGENTS</div>
          {Object.entries(AGENT_COLORS).map(([name, color]) => (
            <div key={name} style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 3, fontSize: 11 }}>
              <div style={{ width: 10, height: 10, borderRadius: 2, background: color, flexShrink: 0 }}/>
              <span style={{ color: '#444' }}>{name}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}

function App() {
  const [input, setInput]           = useState('')
  const [messages, setMessages]     = useState([])
  const [isLoading, setIsLoading]   = useState(false)
  const [sessionId, setSessionId]   = useState(uuidv4())
  const [traces, setTraces]         = useState([])
  const [showTraces, setShowTraces] = useState(false)
  const [showFeedback, setShowFeedback]       = useState(false)
  const [feedbackGiven, setFeedbackGiven]     = useState(false)
  const [feedbackComment, setFeedbackComment] = useState('')
  const [isHelpful, setIsHelpful]             = useState(null)
  const [accessControlOn, setAccessControlOn] = useState(true)
  const messagesEndRef = useRef(null)

  const scrollToBottom = () => messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  useEffect(() => scrollToBottom(), [messages, showFeedback])

  const fetchTraces = async (sid = sessionId) => {
    try {
      const res  = await fetch(`${API_BASE_URL}/traces?session_id=${sid}`)
      const data = await res.json()
      setTraces(data.traces || [])
    } catch (_) {}
  }

  const handleSend = async (text = null) => {
    const messageText = (typeof text === 'string' ? text : input).trim()
    if (!messageText) return
    setMessages(prev => [...prev, { text: messageText, sender: 'user', timestamp: getCurrentTime() }])
    setInput('')
    setIsLoading(true)
    setShowFeedback(false)
    setFeedbackGiven(false)
    setFeedbackComment('')
    setIsHelpful(null)
    try {
      const res  = await fetch(`${API_BASE_URL}/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          question: messageText,
          session_id: sessionId,
          // email, teams_country, teams_timezone — all from Teams SSO after integration
          email: null,
          teams_country: null,
          teams_timezone: null,
          access_control: accessControlOn,
        })
      })
      const data = await res.json()
      setMessages(prev => [...prev, {
        text: data.answer || 'Error: No answer received',
        sender: 'assistant',
        sources: data.sources || [],
        suggestedQuestions: data.suggested_questions || [],
        timestamp: getCurrentTime()
      }])
      await fetchTraces()
    } catch (error) {
      setMessages(prev => [...prev, { text: "Sorry, I'm having trouble connecting to the HR services.", sender: 'assistant' }])
    } finally {
      setIsLoading(false)
    }
  }

  const handleNewChat = async () => {
    try {
      await fetch(`${API_BASE_URL}/new-chat`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question: '', session_id: sessionId })
      })
    } catch (_) {}
    const newSid = uuidv4()
    setMessages([])
    setSessionId(newSid)
    setShowFeedback(false)
    setTraces([])
  }

  const submitFeedback = async (manualHelpful = null) => {
    const helpfulValue = manualHelpful !== null ? manualHelpful : isHelpful
    try {
      await fetch(`${API_BASE_URL}/feedback`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: sessionId, helpful: helpfulValue === 'yes', comment: feedbackComment })
      })
    } catch (_) {}
    setFeedbackGiven(true)
    setTimeout(() => setShowFeedback(false), 2000)
  }

  const getFileUrl = (src) => {
    if (!src) return '#'
    return `${API_BASE_URL}/documents/${src.split(/[/\\]/).pop()}`
  }

  return (
    <div className="app-container" style={{ marginRight: showTraces ? 360 : 0 }}>
      <div className="main-layout">
        <header className="chat-header">
          <div style={{ display: 'flex', alignItems: 'center' }}>
            <img src={skyeLogo} alt="SKYE Logo" className="header-logo-img" />
            <div className="header-title">
              SKYE 2.0
              <span style={{ fontSize: 11, fontWeight: 400, opacity: 0.6, marginLeft: 6 }}>Multi-Agent</span>
            </div>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            {/* Access Control toggle */}
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <span style={{ fontSize: 10, color: 'rgba(255,255,255,0.6)', whiteSpace: 'nowrap' }}>Access Control</span>
              <div
                onClick={() => setAccessControlOn(v => !v)}
                style={{
                  width: 36, height: 20, borderRadius: 10, cursor: 'pointer',
                  background: accessControlOn ? '#1abc9c' : 'rgba(255,255,255,0.2)',
                  position: 'relative', transition: 'background 0.2s',
                }}
                title={accessControlOn ? 'Access Control ON — location enforcement active' : 'Access Control OFF — no user identity sent'}
              >
                <div style={{
                  width: 16, height: 16, borderRadius: '50%', background: '#fff',
                  position: 'absolute', top: 2,
                  left: accessControlOn ? 18 : 2,
                  transition: 'left 0.2s', boxShadow: '0 1px 3px rgba(0,0,0,0.3)',
                }} />
              </div>
            </div>
            <button
              onClick={() => { setShowTraces(v => !v); if (!showTraces) fetchTraces() }}
              className="new-chat-icon-btn" title="Agent Traces"
              style={{ background: showTraces ? '#1a2332' : undefined, color: showTraces ? '#fff' : undefined }}
            ><TraceIcon /></button>
            <button onClick={handleNewChat} className="new-chat-icon-btn" title="Start New Chat">
              <span style={{ fontSize: 20 }}>+</span>
            </button>
          </div>
        </header>

        <div className="messages-container">
          {messages.length === 0 && (
            <div style={{ textAlign: 'center', marginTop: '4rem', color: '#666' }}>
              <img src={skyeLogo} alt="SKYE Logo" style={{ width: 80, height: 80, marginBottom: '1rem', borderRadius: '50%' }} />
              <h3>Welcome to SKYE 2.0</h3>
              <p style={{ maxWidth: 600, margin: '0 auto', lineHeight: 1.5 }}>
                Hello! I'm SKYE, your Limitless HR companion — now powered by a multi-agent architecture.
                Ask me anything about HR policies and I'll navigate the knowledge base for you.
              </p>
              <div style={{
                margin: '1rem auto', padding: '8px 14px', borderRadius: 8,
                display: 'inline-block', fontSize: 12,
                background: accessControlOn ? '#e8f5e9' : '#fff3e0',
                color: accessControlOn ? '#2e7d32' : '#e65100',
              }}>
                <strong>{accessControlOn ? '🛡️ Access Control ON' : '⚠️ Access Control OFF'}</strong>
                {accessControlOn && <span style={{ marginLeft: 6 }}> — email, country &amp; timezone via Teams SSO</span>}
                {!accessControlOn && <span style={{ marginLeft: 6 }}> — No location enforcement</span>}
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, justifyContent: 'center', maxWidth: 520, margin: '1.5rem auto 0' }}>
                {['Translation','QueryUnderstanding','Retrieval','ReRanking','Guardrails','Generation','PostValidation'].map(a => (
                  <div key={a} style={{
                    background: `${AGENT_COLORS[a+'Agent']}20`, border: `1px solid ${AGENT_COLORS[a+'Agent']}50`,
                    color: AGENT_COLORS[a+'Agent'], padding: '3px 10px', borderRadius: 20, fontSize: 11, fontWeight: 500
                  }}>{a}</div>
                ))}
              </div>
            </div>
          )}

          {messages.map((msg, index) => (
            <div key={index} className="message-group">
              <div className={`message-row ${msg.sender}`}>
                {msg.sender === 'assistant' && <img src={skyeLogo} alt="SKYE Avatar" className="assistant-avatar" />}
                <div className="message-content">
                  <div className="message-metadata">
                    {msg.sender === 'assistant' && <span className="message-name">SKYE</span>}
                    <span className="message-timestamp">{msg.timestamp}</span>
                  </div>
                  <div className="message-bubble">
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.text}</ReactMarkdown>
                  </div>
                  {msg.sources?.length > 0 && (
                    <div className="sources-container">
                      <div className="sources-title">Sources:</div>
                      {msg.sources.map((s, i) => (
                        <a key={i} href={getFileUrl(s)} target="_blank" rel="noopener noreferrer" className="source-item">
                          {s.split(/[/\\]/).pop()}
                        </a>
                      ))}
                    </div>
                  )}
                  {msg.suggestedQuestions?.length > 0 && (
                    <div className="suggestions-container">
                      <div className="suggestions-list">
                        {msg.suggestedQuestions.map((q, i) => (
                          <button key={i} className="suggestion-chip" onClick={() => handleSend(q)}>{q}</button>
                        ))}
                      </div>
                    </div>
                  )}
                  {msg.sender === 'assistant' && index === messages.length - 1 && !showFeedback && !feedbackGiven && (
                    <div className="feedback-actions">
                      <button className={`feedback-btn ${isHelpful === 'yes' ? 'active up' : ''}`} title="Helpful"
                        onClick={() => { setIsHelpful('yes'); submitFeedback('yes') }}><ThumbsUpIcon /></button>
                      <button className={`feedback-btn ${isHelpful === 'no' ? 'active down' : ''}`} title="Not Helpful"
                        onClick={() => { setIsHelpful('no'); setShowFeedback(true) }}><ThumbsDownIcon /></button>
                    </div>
                  )}
                </div>
              </div>
            </div>
          ))}

          {showFeedback && !isLoading && (
            <div className="message-row assistant">
              <div className="message-content" style={{ width: '100%' }}>
                <div className="feedback-container">
                  {!feedbackGiven ? (
                    <>
                      <div className="feedback-question">Was this response helpful? *</div>
                      <div className="feedback-options">
                        <label className="feedback-option"><input type="radio" name="helpful" checked={isHelpful === 'yes'} onChange={() => setIsHelpful('yes')} /> Yes</label>
                        <label className="feedback-option"><input type="radio" name="helpful" checked={isHelpful === 'no'} onChange={() => setIsHelpful('no')} /> No</label>
                      </div>
                      <textarea className="feedback-textarea" placeholder="Provide additional comments" rows="3" value={feedbackComment} onChange={e => setFeedbackComment(e.target.value)} />
                      <div className="feedback-actions" style={{ justifyContent: 'flex-start', gap: 10 }}>
                        <button className="submit-btn" onClick={() => submitFeedback()} disabled={!isHelpful} style={{ opacity: isHelpful ? 1 : 0.5 }}>Submit</button>
                        <button className="cancel-btn" onClick={() => { setShowFeedback(false); setIsHelpful(null); setFeedbackComment('') }}>Cancel</button>
                      </div>
                    </>
                  ) : (
                    <div style={{ color: 'green', fontStyle: 'italic' }}>Thank you for your feedback!</div>
                  )}
                </div>
              </div>
            </div>
          )}

          {isLoading && (
            <div className="message-row assistant">
              <div className="message-bubble" style={{ fontStyle: 'italic', color: '#666' }}>Typing…</div>
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>

        <div className="input-area">
          <div className="input-wrapper">
            <input
              className="main-input" type="text"
              placeholder="Ask about HR policies…"
              value={input} onChange={e => setInput(e.target.value)}
              onKeyDown={e => e.key === 'Enter' && handleSend()}
              disabled={isLoading}
            />
            <div className={`send-action ${(!input.trim() || isLoading) ? 'disabled' : ''}`} onClick={handleSend}>➤</div>
          </div>
        </div>
      </div>

      {showTraces && <TracePanel traces={traces} sessionId={sessionId} onClose={() => setShowTraces(false)} />}
    </div>
  )
}

export default App
